"""Policy-position matching used by the decision-support engine."""


def _valid_position(value):
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 5


def policy_match(user_preference, candidate_position):
    """Return 0-100 alignment between a voter preference and a candidate position.

    ``None`` on either side means "not available / no preference" and returns
    ``None`` so the item is excluded rather than scored as zero.
    """
    if user_preference is None or candidate_position is None:
        return None
    if not _valid_position(user_preference):
        raise ValueError("Your policy preference must be a whole number from 1 to 5.")
    if not _valid_position(candidate_position):
        raise ValueError("Candidate policy position must be a whole number from 1 to 5.")
    return (1 - abs(user_preference - candidate_position) / 4) * 100
