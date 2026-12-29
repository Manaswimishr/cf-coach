# ML

Analysis and evaluation scripts. They read the database on your computer, use no network and change
nothing. Run them from the repo root with the virtual environment activated and the database running.

| Command | What it shows |
|---|---|
| `python ml/check_cutoffs.py` | how topic scores are spread (this led to the focus area rule) |
| `python ml/evaluate.py` | hit rate@10 of the baseline and simpler methods, on the validation period |

**Do not run `python ml/evaluate.py --final-test`** before the final comparison at the end of Phase 4.
The test period only gives an honest result if nobody has looked at it while making decisions.
