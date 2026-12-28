import random

import pytest

from app.codeforces.schemas import ApiRatedUser
from app.services.sampling import band_for, choose_sample


@pytest.mark.parametrize(
    ("rating", "band"),
    [
        (-20, "<1000"), (999, "<1000"), (1000, "1000-1199"), (1199, "1000-1199"),
        (1799, "1600-1799"), (1800, "1800-1899"), (1899, "1800-1899"), (1900, "1900-2099"),
        (2299, "2100-2299"), (2300, "2300-2599"), (2599, "2300-2599"), (2600, "2600+"),
    ],
)  # fmt: skip
def test_band_edges(rating, band):
    assert band_for(rating) == band


def make_users():
    ratings = [900] * 30 + [1500] * 30 + [2700] * 4
    return [
        ApiRatedUser(handle=f"user{i}", rating=rating, maxRating=rating)
        for i, rating in enumerate(ratings)
    ]


def test_takes_the_quota_from_each_band_or_everyone_if_there_are_fewer():
    sample = choose_sample(make_users(), per_band=10)
    bands = [band_for(user.rating) for user in sample]
    assert (bands.count("<1000"), bands.count("1400-1599"), bands.count("2600+")) == (10, 10, 4)
    assert len({user.handle for user in sample}) == 24


def test_sample_depends_only_on_the_seed_not_on_the_input_order():
    users = make_users()
    shuffled = random.Random(1).sample(users, len(users))
    assert choose_sample(users, per_band=10) == choose_sample(shuffled, per_band=10)
    assert choose_sample(users, per_band=10) != choose_sample(users, per_band=10, seed=7)
