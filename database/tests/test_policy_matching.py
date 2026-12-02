"""Tests for the policy-position matching formula."""
import pytest

from recommendation.policy_matching import policy_match


def test_identical_positions_match_fully():
    for value in range(1, 6):
        assert policy_match(value, value) == pytest.approx(100.0)


def test_extreme_disagreement_matches_zero():
    assert policy_match(1, 5) == pytest.approx(0.0)
    assert policy_match(5, 1) == pytest.approx(0.0)


def test_one_step_apart_matches_75_percent():
    assert policy_match(3, 4) == pytest.approx(75.0)
    assert policy_match(5, 4) == pytest.approx(75.0)


def test_two_steps_apart_matches_50_percent():
    assert policy_match(1, 3) == pytest.approx(50.0)


@pytest.mark.parametrize("user,candidate", [(None, 3), (3, None), (None, None)])
def test_missing_side_is_not_scored(user, candidate):
    assert policy_match(user, candidate) is None


@pytest.mark.parametrize("user,candidate", [
    (0, 3), (6, 3), (True, 3), ("3", 3), (3, 0), (3, 6), (3, False), (3, "4"),
])
def test_invalid_values_raise(user, candidate):
    with pytest.raises(ValueError):
        policy_match(user, candidate)
