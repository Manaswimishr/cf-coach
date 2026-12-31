"""Our own reading of the trained model must agree with XGBoost itself."""

import numpy as np
import pytest
import xgboost
from solve_model import XGBOOST_SETTINGS

from app.services.solve_trees import SolveTrees


@pytest.mark.parametrize("solved_share", [0.5, 0.96])
@pytest.mark.parametrize("settings", [XGBOOST_SETTINGS[0], XGBOOST_SETTINGS[-1]])
def test_same_probabilities_as_xgboost(settings, solved_share, tmp_path):
    random = np.random.default_rng(1)
    features = random.normal(size=(4000, 8)) * [300, 1, 10, 0.1, 5, 1, 1000, 1]
    features[random.random(features.shape) < 0.1] = np.nan  # missing values take their own way
    features[:, 1] = np.round(features[:, 1])  # values that are exactly at a limit
    solved = random.random(4000) < np.where(features[:, 0] > 0, solved_share - 0.3, solved_share)
    model = xgboost.XGBClassifier(**settings, random_state=0).fit(features, solved)
    file = tmp_path / "model.json"
    model.get_booster().save_model(file)

    ours = SolveTrees(file.read_bytes()).predict(features)
    assert np.allclose(ours, model.predict_proba(features)[:, 1], atol=1e-6)
    assert ours.std() > 0.05  # the comparison would mean nothing if all were equal


def test_another_kind_of_model_is_refused():
    with pytest.raises(ValueError, match="probabilities"):
        SolveTrees(b'{"learner": {"objective": {"name": "reg:squarederror"}}}')
