"""Optional decision-support engine.

The package never writes votes or election tallies. It turns questionnaire
answers and recorded candidate evidence into a transparent compatibility score.
"""
from recommendation.explainability import DISCLAIMER, HOW_CALCULATED, explain
from recommendation.policy_matching import policy_match
from recommendation.scoring import (
    DEFAULT_MIN_COVERAGE,
    rank_candidates,
    recommend,
    score_candidate,
    validate_preferences,
)

__all__ = [
    "DEFAULT_MIN_COVERAGE",
    "DISCLAIMER",
    "HOW_CALCULATED",
    "explain",
    "policy_match",
    "rank_candidates",
    "recommend",
    "score_candidate",
    "validate_preferences",
]
