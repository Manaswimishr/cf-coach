# Phase 1: how data collection works

## In one paragraph

We download the list of active rated users (about 38,000), choose up to 500 from each rating band,
and save that list. Then, one user at a time, we fetch their submissions and rating history, work out
their rating at the time of each submission, and save everything in one transaction.

## Step by step

1. `prepare` (first run only) stores all problems and the chosen users with status `pending`.
2. `users_to_collect` lists users who are not done yet.
3. For each user, the client makes two requests: `user.status` and `user.rating`.
4. `save_user_history` skips team submissions, adds unknown problems, calculates
   `rating_at_submission`, saves the rows and marks the user `done`, all in one transaction.
5. At the end, `link_twins` connects Div1/Div2 copies of the same problem and writes the pairs to
   `data/twin_pairs.csv`.

## The important files

| File | Job |
|---|---|
| `app/codeforces/rate_limiter.py` | at most one request every 2 seconds, for all processes |
| `app/codeforces/client.py` | sends requests, retries, turns errors into clear exceptions |
| `app/codeforces/schemas.py` | checks the API data with Pydantic |
| `app/services/sampling.py` | bands and random sample |
| `app/services/user_history.py` | rating at submission, team filter, saving |
| `app/services/problems.py` | problem list and twins |
| `app/services/collector.py` | the main loop, progress and failures |
| `scripts/collect_data.py` | the command line |

## The rate limiter with an example

The row says "next request allowed at 10:00:04.0". The time is 10:00:03.0.

1. Process A locks the row, takes 10:00:04.0, writes 10:00:06.1, commits, sleeps 1.0 s.
2. Process B, a moment later, locks the row, takes 10:00:06.1, writes 10:00:08.2, commits, sleeps
   3.1 s.

They never start at the same time, and nobody holds the lock while sleeping.

## Rating at submission with an example

Rating changes: day 10 -> 1400, day 20 -> 1500.

| Submitted on | Rating stored |
|---|---|
| day 5 | NULL (no rated contest yet) |
| day 10 | 1400 |
| day 19 | 1400 (the 1500 is still in the future) |
| day 25 | 1500 |

## Known limits of the data

- Only users active in the last month are included. People who quit are missing.
- Higher bands are over-represented compared with real Codeforces. This is on purpose, so that a
  model sees enough strong users, but averages over the sample are not averages over Codeforces.
- New accounts show an artificially low rating during their first few contests.

## Interview questions

**1. What is data leakage, and how do you prevent it here?**
Leakage is when training data contains information that would not exist at prediction time. Suppose
a user solved a problem in 2022 rated 1200 and is 1900 today. Storing 1900 would tell the model
about the future, so test results would look good and real predictions would be bad. We store the
rating that was valid at the moment of the submission.

**2. Why commit before sleeping in the rate limiter?**
A row lock lasts until the transaction ends. Sleeping first would hold the lock and a database
connection for up to seconds, and everyone else would be stuck. Reserving a slot takes
milliseconds; the waiting then needs no lock, because the slot is already ours.

**3. What happens if the power fails halfway through?**
PostgreSQL transactions are all or nothing. The user in progress is rolled back and stays
`pending`; finished users are safe. The next run asks for users who are not done and continues. This
was tested by killing the process.

**4. Why sample by rating band instead of 500 x 10 random users?**
That is stratified sampling. About half of the active users are below 1000, and only 43 are 2600 or
higher. A plain random sample would contain almost no strong users, so a model could not learn how
they behave.

**5. How do you find the rating at a submission efficiently?**
Sort the rating changes by time, then use binary search (`bisect_right`) to find the last change at or
before the submission. That is O(log n) for each submission instead of scanning all changes.
`bisect_right` rather than `bisect_left` makes a change at exactly the same second count.
