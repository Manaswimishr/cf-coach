"""Chooses which users to collect: up to 500 from each rating band."""

import random

from app.codeforces.schemas import ApiRatedUser

USERS_PER_BAND = 500
RANDOM_SEED = 42

# (name, lowest rating in the band), from highest to lowest
BANDS = [
    ("2600+", 2600),
    ("2300-2599", 2300),
    ("2100-2299", 2100),
    ("1900-2099", 1900),
    ("1800-1899", 1800),
    ("1600-1799", 1600),
    ("1400-1599", 1400),
    ("1200-1399", 1200),
    ("1000-1199", 1000),
]
LOWEST_BAND = "<1000"


def band_for(rating: int) -> str:
    for name, lowest_rating in BANDS:
        if rating >= lowest_rating:
            return name
    return LOWEST_BAND


def choose_sample(
    users: list[ApiRatedUser], per_band: int = USERS_PER_BAND, seed: int = RANDOM_SEED
) -> list[ApiRatedUser]:
    """Return the sample in random order. The same users and seed give the same result."""
    rng = random.Random(seed)
    by_band: dict[str, list[ApiRatedUser]] = {}
    # Sort first, so the result does not depend on the order the API returned.
    for user in sorted(users, key=lambda user: user.handle):
        by_band.setdefault(band_for(user.rating), []).append(user)

    sample = []
    for band in sorted(by_band):
        members = by_band[band]
        sample += rng.sample(members, min(per_band, len(members)))
    # Mix the bands, so that a half-finished collection still covers all of them.
    rng.shuffle(sample)
    return sample
