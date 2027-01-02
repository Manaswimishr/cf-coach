# ML

Analysis and evaluation scripts. They read the database on your computer and use no network. They change
nothing, except that `build_recommender.py` writes two files to `data/`. Run them from the repo root with the virtual environment
activated and the database running (see "Development" in the [README](../README.md)).

| Command | What it shows |
|---|---|
| `python ml/check_cutoffs.py` | how topic scores are spread (this led to the focus area rule) |
| `python ml/evaluate.py` | hit rate@10 of the baseline and simpler methods, on the validation period |
| `python ml/train.py` | AUC of the solve model, hit rate@10 of the ranking methods, ablation |
| `python ml/final_test.py` | rehearsal of the final comparison with fixed settings, on validation |
| `python ml/build_recommender.py` | prepares the files that the app needs for recommendations |

`build_recommender.py` also runs without Python on your computer: see the [README](../README.md).

The scripts need the packages in `ml/requirements.txt`, which `backend/requirements-dev.txt` includes.
`evaluate.py` and `train.py` cannot read the test period at all.


**`python ml/final_test.py --final-test` reads the test period. Run it once, after the settings are
approved.** The result is saved in `data/final_test_result.txt`; running it again only shows that file.
The test period only gives an honest result if nobody has looked at it while making decisions.
