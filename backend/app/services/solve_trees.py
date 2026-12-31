"""Uses the trained XGBoost model without the XGBoost package.

Training is the hard part, and it stays in ml/. A finished model is only a list of decision trees.
Each tree asks simple questions ("is the rating difference below 120?") until it reaches a leaf with
a number. The sum of these numbers, squeezed between 0 and 1, is the probability.

XGBoost would make the app too large for one function on Vercel. A test checks that both agree.
"""

import json

import numpy as np


class SolveTrees:
    def __init__(self, model_json: bytes):
        learner = json.loads(model_json)["learner"]
        if learner["objective"]["name"] != "binary:logistic":
            raise ValueError("This is not a model for probabilities.")
        self.trees = [
            {
                "feature": np.array(tree["split_indices"]),
                # In a leaf, this is not a limit but the number to add.
                "limit": np.array(tree["split_conditions"], dtype=np.float32),
                "left": np.array(tree["left_children"]),
                "right": np.array(tree["right_children"]),
                "missing_goes_left": np.array(tree["default_left"], dtype=bool),
            }
            for tree in learner["gradient_booster"]["model"]["trees"]
        ]
        # The start value is stored as a probability. Newer versions write it in brackets.
        start = float(learner["learner_model_param"]["base_score"].strip("[]"))
        self.start = np.log(start / (1 - start))

    def predict(self, features: np.ndarray) -> np.ndarray:
        """The probability for each row."""
        features = features.astype(np.float32)  # XGBoost compares with this precision too
        rows = np.arange(len(features))
        total = np.full(len(features), self.start)
        for tree in self.trees:
            node = np.zeros(len(features), dtype=int)  # every row starts at the root
            while (inside := tree["left"][node] != -1).any():
                value = features[rows, tree["feature"][node]]
                go_left = np.where(
                    np.isnan(value), tree["missing_goes_left"][node], value < tree["limit"][node]
                )
                next_node = np.where(go_left, tree["left"][node], tree["right"][node])
                node = np.where(inside, next_node, node)
            total += tree["limit"][node]
        return 1 / (1 + np.exp(-total))
