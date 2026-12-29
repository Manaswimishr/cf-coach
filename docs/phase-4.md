# Phase 4: how the models work

**Status:** done. The final test was run once and nothing was changed afterwards.

## In one paragraph

Two models answer two questions. The solve model says how likely a user is to solve a problem if they
try it. The attempt model says which problems a user is likely to try. The first is measured with AUC,
the second with hit rate@10. Everything is trained on the past and measured on the 4 weeks after it.

## Step by step

1. `history.py` (in `backend/app/services` since Phase 5) reads one row per user and problem: first try, first solve, rating at that time.
2. `solve_features.py` (same folder) describes each try with what was known just before it.
3. `solve_model.py` trains logistic regression and XGBoost and compares their AUC.
4. `ranking.py` takes a snapshot at the cutoff and gives every candidate three scores: popularity,
   recent popularity and similar users.
5. The top 100 of each score form a pool. The attempt model orders the pool and takes 10.
6. `train.py` does all of this and prints the report.

## AUC

Take one solved and one unsolved try at random. AUC is the chance that the model gives the solved one
the higher probability. 0.5 is guessing, 1.0 is perfect. It judges only the order, so the report also
checks the probabilities themselves: of all tries with about 70%, were about 70% solved?

## Similar users with an example

You tried problems A and B. Someone else tried A, B and C.

- In common: 2. Cosine = 2 / sqrt(2 x 3) = 0.82.
- Problem C gets 0.82 points from this user. The points of the 50 or 200 closest users are added up.

## Validation results (2 to 30 November 2026)

**Solve model** (20,545 tries, 96% solved)

| Model | AUC |
|---|---|
| Rating difference only | 0.606 ± 0.027 |
| Logistic regression | 0.721 ± 0.024 |
| XGBoost | 0.775 ± 0.018 |

**Ranking** (1,668 users)

| Method | Hit rate@10 | Compared with popular in range |
|---|---|---|
| Popular in range | 12.2% ± 1.6 | |
| Recent popularity, 30 days | 18.1% ± 1.8 | +5.9 ± 1.9 |
| Similar users, 50 users, 90 days | 20.3% ± 1.9 | +8.2 ± 1.9 |
| Attempt model | 21.3% ± 2.0 | +9.1 ± 1.9 |

**Ablation:** without similar users the attempt model loses 4.0 points (± 1.6), without solve
probability 1.2 (± 0.9). The changes for popularity (0.8 ± 0.9), rating difference and focus areas are
within their margins.

## Final test (30 November to 28 December 2026), run once

**Ranking** (2,003 users, settings frozen before the test)

| Method | Hit rate@10 | Compared with popular in range |
|---|---|---|
| Popular in range | 13.5% ± 1.5 | |
| Recent popularity, 30 days | 20.9% ± 1.8 | +7.4 ± 1.9 |
| **Similar users (final method)** | **24.2% ± 1.9** | **+10.7 ± 1.8** |
| Attempt model | 24.8% ± 1.9 | +11.3 ± 1.8 |

- Success was defined before the test: similar users must beat popular in range by more than the
  margin. It does.
- The attempt model is +0.6 ± 1.0 better than similar users, so the two are tied. The simpler one wins.

**Solve model** (34,572 tries, 97% solved)

| Model | AUC |
|---|---|
| Rating difference only | 0.645 ± 0.026 |
| Logistic regression | 0.761 ± 0.029 |
| XGBoost | 0.803 ± 0.029 |

Probabilities above 70% are right (81% solved when it says 80%, 98% when it says 97%). Below 50% there
were only 33 tries, so low percentages cannot be trusted.

The rates of validation and test should not be compared directly: they are different weeks and
different users. The comparison between methods in the same weeks is what counts.

## Interview questions

**1. Why is a good solve model not enough for recommendations?**
It answers "can you solve this if you try?". The highest probabilities belong to very easy problems that
nobody looks for. Hit rate@10 asks what users try, which depends on popularity and on people like them.

**2. Logistic regression or XGBoost: what is the difference?**
Logistic regression adds up weighted inputs, so each input always pushes in one direction. XGBoost
builds many small decision trees, each correcting the previous ones, so it can learn rules such as "tag
experience matters only for hard problems". It is harder to explain and can learn noise, so it must
earn its place with a clearly better AUC.

**3. How can you be sure that no feature contains the future?**
Every feature counts events before a given time in a sorted list. A test deletes everything after the
cutoff and checks that the features stay exactly the same. Another adds data in the test period and
checks that the whole report does not change.

**4. Why does the attempt model learn from a different period than the one you measure?**
It needs answers to learn from: what users really tried. Learning them from the measured weeks would be
cheating. So it learns from the 4 weeks before, and then has to work on new weeks.

**5. What does your ablation tell you, and what does it not?**
It shows how much the full model depends on one input group. If removing a group changes little, the
others may contain the same information. It does not show how good that group is alone.
