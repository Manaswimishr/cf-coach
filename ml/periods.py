"""The time periods for all experiments (agreed before the first evaluation). All times are midnight UTC on a Monday.

    history            | validation              | test
    ... to 2 Nov 2026  | 2 Nov to 30 Nov 2026    | 30 Nov to 28 Dec 2026

Collection started on 28 December 2026, so every user's data is complete up to TEST_END.
Do not look at anything after VALIDATION_END before the final comparison.
"""

from datetime import UTC, datetime

# The attempt model (Phase 4) learns from the 4 weeks before the period it is measured on.
ATTEMPT_TRAINING_START = datetime(2026, 10, 5, tzinfo=UTC)
VALIDATION_START = datetime(2026, 11, 2, tzinfo=UTC)
VALIDATION_END = datetime(2026, 11, 30, tzinfo=UTC)
TEST_START = VALIDATION_END
TEST_END = datetime(2026, 12, 28, tzinfo=UTC)
