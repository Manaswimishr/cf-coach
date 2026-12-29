# Phase 2: how the profile page works

## In one paragraph

You type a handle. The backend looks in the database. If the user is missing or older than 24 hours,
it fetches them from Codeforces with the same code as the collector. Then it combines the submissions
into one result per problem, groups the problems by topic, and compares each topic with how that user
usually does.

## Step by step

1. The page asks for `/summary` first. Only when that is done, it asks for `/topics` and
   `/rating-history` together, which then come from the database.
2. `get_user_id` returns a stored user if they are fresh. If not, it takes a lock for this handle,
   looks again, and fetches the user.
3. `load_attempts` reads the submissions, oldest first, with twins replaced by the original problem.
4. `summarize_problems` makes one result per problem: solved or not, and wrong attempts before that.
5. `topic_stats` groups the results by tag and calculates the numbers and the score.

## The important files

| File | Job |
|---|---|
| `backend/app/services/topics.py` | all calculations, without any database code |
| `backend/app/services/profile.py` | finding, fetching and refreshing a user |
| `backend/app/api/profile.py` | the three endpoints |
| `backend/app/main.py` | turns errors into clear answers |
| `frontend/src/App.tsx` | search, loading and error states |
| `frontend/src/Topics.tsx`, `RatingChart.tsx`, `SummaryCards.tsx` | the parts of the page |

## The score with an example

A user rated 1200 tries 10 dp problems rated 1200 and solves all of them. Over all problems, their
average diff is +0.1.

1. Equal ratings give expected = 0.5.
2. Each solved problem gives diff = 1 - 0.5 = +0.5.
3. Compared with the user's average: 0.5 - 0.1 = +0.4.
4. Score = 10 x 0.4 / (10 + 5) = +0.27, which is high enough to be one of the **strengths**, if at most two
   topics score higher.

With only 5 such problems the score would be 5 x 0.4 / 10 = +0.20: less data, less certainty.

## Focus areas and strengths

The first version called a topic "weak" at -0.10 or lower. On the full sample, 57% of users had no weak
topic at all, so there is no fixed cutoff any more. **Focus areas** are the 3 lowest topics below 0,
**strengths** the 3 highest above 0. There can be fewer than 3.

## Errors

| Situation | Status | Code |
|---|---|---|
| Unknown or invalid handle | 404 | `handle_not_found` |
| User without individual submissions | 404 | `no_submissions` |
| Codeforces does not answer | 503 | `codeforces_unavailable` |

## Why numbers can differ from the Codeforces profile page

- Team submissions are not counted here.
- A problem shared by two contests counts once here.
- Our data can be up to 24 hours old.

## Interview questions

**1. Why not simply call the topic with the lowest solve rate the weakest?**
Because it ignores difficulty. Someone who solves 60% of very hard graph problems may be better at
graphs than at strings, where they solve 90% of very easy ones. The Elo formula first says how often a
user with this rating would solve each problem. We then look at the difference.

**2. Why do you subtract the user's average?**
The Elo formula describes one try in a contest. In practice people retry and read editorials, so they
solve far more than expected, and every topic would look strong. Subtracting their own average leaves
the question "is this topic better or worse than the rest of your topics?"

**3. Three requests for a new user arrive at the same time. What happens?**
The first one takes an advisory lock for that handle and fetches the user. The others wait. When they
get the lock they look in the database again, find the user, and do not fetch. This is called
double-checked locking. PostgreSQL releases the lock when the transaction ends, even after a crash.

**4. Why may this score not be used to train the model?**
If a user was unrated at the first attempt, the score uses their current rating. That is the future
seen from that moment. A model trained on it would look better in tests than it really is.

**5. Why are the calculations separate from the endpoints and the database?**
`topics.py` takes plain Python objects and returns plain Python objects. So the tests can check it
against numbers worked out by hand, without a database or a web server.
