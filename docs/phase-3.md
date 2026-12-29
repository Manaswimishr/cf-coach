# Phase 3: how the baseline recommender works

## In one paragraph

A baseline is a simple method that later models must beat. Ours recommends 10 problems near the user's
rating: first problems from their focus areas, then others, always the most popular first. To test it,
we go back to 2 November 2026, recommend with only what was known then, and check what users really
tried in the next 4 weeks.

## Step by step

1. `load_candidates` finds all listed, rated problems that a sampled user tried at least 14 days before
   the cutoff. It counts how many sampled users tried each one. This is the popularity.
2. For each user, `load_data` finds the rating, focus areas and attempted problems at the cutoff.
3. `problems_in_range` keeps new problems near the user's rating.
4. `recommend` puts focus area problems first and takes 10.
5. `evaluate.py` checks whether the user tried one of them in the period, and does the same for three
   simpler methods.

## The important files

| File | Job |
|---|---|
| `backend/app/services/recommender.py` | candidates and recommendations; Phase 5 will reuse it |
| `backend/app/services/topics.py` | scores, focus areas and strengths |
| `ml/periods.py` | the dates of the split |
| `ml/evaluate.py` | hit rate@10 and the comparison |
| `ml/check_cutoffs.py` | the check that replaced the fixed cutoff |

## An example

A user is rated 1200 and has the focus area dp. The range is 0 to +200, so problems from 1200 to 1400.

1. 12 new dp problems are in the range: the 10 most popular ones are recommended.
2. With only 4 such problems, the list is those 4, then the 6 most popular others.
3. If the user tries one or more of the 10 during the period, it is a hit (1). If not, it is a miss (0).
4. Hit rate@10 is the average over all evaluated users.

For the random method we calculate the chance. With 30 problems in the range, of which the user later
tried 1, a random list of 10 contains it with a chance of 10/30 = 33%.

## Reading the results

`12.0% ± 1.5` means that the true value is probably between 10.5% and 13.5%. The most important line is
`baseline - popular in range`. If the difference is smaller than its margin, we cannot say that focus
areas help.

## Validation results (2 to 30 November 2026, 1,668 users)

| Method | Range | Hit rate@10 |
|---|---|---|
| Random in range | 0 to +200 | 3.2% ± 0.3 |
| Most popular | any | 9.8% ± 1.4 |
| **Popular in range** | 0 to +200 | **12.2% ± 1.6** |
| Baseline (focus areas first) | 0 to +200 | 10.7% ± 1.5 |

- Matching the rating helps. Putting focus areas first does not: -1.4 points (± 1.3) compared with
  popular in range. So "popular in range" is the method to beat in Phase 4.
- The three rating ranges are too close to call.
- Strings (42% of users) and games (35%) are the most common focus areas.

## Interview questions

**1. Why do you split by time and not randomly?**
With a random split, the recommender could learn from December to "predict" November. In the real app
the future is unknown, so the result would be too good. A split by time tests the real situation.

**2. Where could information from the future leak in, and how did you prevent it?**
Through the rating, focus areas, popularity, candidate list and settings. The first four use only data
from before the cutoff. Codeforces' own solved count is today's number, so I don't use it. Settings are
chosen on validation, and the test period stays unread. Tests add future data and check that the
recommendations stay the same.

**3. Why do you need both "popular in range" and "most popular"?**
"Most popular" shows the value of matching the difficulty. "Popular in range" is my baseline without
focus areas, so it shows the value of focus areas alone. Without it, I might praise focus areas for
something that the rating range does.

**4. What are the weak points of hit rate@10?**
It counts what users would have tried anyway. Perhaps they never saw a problem that would have helped
them more. It also treats one hit and five hits the same. A real test would show recommendations to
users and measure their progress.

**5. Is your sample fair?**
Not completely. Users were chosen by their rating and activity in December 2026, after both cutoffs.
People who quit before that are missing (survivorship bias), so the numbers are probably too good for
all users. Every method is tested on the same users, so comparing the methods is safer than trusting
the exact numbers.
