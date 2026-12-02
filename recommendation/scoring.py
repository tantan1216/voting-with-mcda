"""Transparent weighted-scoring engine for the optional decision-support tool.

Formula: Compatibility = Σ(weight × match) ÷ Σ(weights)
- qualification match = score ÷ 10
- policy match = 1 − |your preference − candidate position| ÷ 4
Missing or excluded evidence is left out, never scored as zero.
"""
from recommendation.explainability import explain
from recommendation.policy_matching import policy_match

DEFAULT_MIN_COVERAGE = 0.5


def _whole_number(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be a whole number from {low} to {high}.")
    if not low <= value <= high:
        raise ValueError(f"{label} must be a whole number from {low} to {high}.")
    return value


def validate_preferences(raw, criteria_names=None, policy_names=None):
    """Validate and normalise questionnaire answers. Raises ValueError if invalid."""
    if not isinstance(raw, dict):
        raise ValueError("Questionnaire answers must be an object.")

    raw_criteria = raw.get("criteria_weights")
    if raw_criteria is None:
        raw_criteria = {}
    if not isinstance(raw_criteria, dict):
        raise ValueError("criteria_weights must be an object.")
    criteria_weights = {}
    for name, weight in raw_criteria.items():
        if criteria_names is not None and name not in criteria_names:
            raise ValueError(f"Unknown qualification criterion: {name}.")
        criteria_weights[name] = _whole_number(weight, 1, 10, f"Importance of {name}")

    raw_policies = raw.get("policies")
    if raw_policies is None:
        raw_policies = {}
    if not isinstance(raw_policies, dict):
        raise ValueError("policies must be an object.")
    policies = {}
    for name, entry in raw_policies.items():
        if policy_names is not None and name not in policy_names:
            raise ValueError(f"Unknown policy topic: {name}.")
        if not isinstance(entry, dict):
            raise ValueError(f"Policy topic {name} must be an object.")
        preference = entry.get("preference")
        if preference is not None:
            preference = _whole_number(preference, 1, 5, f"Preferred emphasis for {name}")
        weight_value = entry.get("weight", 5)
        if weight_value is None:
            weight_value = 5
        weight = _whole_number(weight_value, 1, 10, f"Importance of {name}")
        policies[name] = {"preference": preference, "weight": weight}

    active = bool(criteria_weights) or any(
        p["preference"] is not None for p in policies.values()
    )
    if not active:
        raise ValueError("Choose at least one qualification or policy topic.")

    return {
        "criteria_weights": criteria_weights,
        "policies": policies,
        "include_unverified": bool(raw.get("include_unverified", False)),
    }


def score_candidate(candidate, preferences, min_coverage=DEFAULT_MIN_COVERAGE):
    """Score one candidate against cleaned preferences."""
    evaluations = candidate.get("evaluations") or {}
    policies = candidate.get("policies") or {}
    include_unverified = preferences.get("include_unverified", False)

    items = []
    missing = []
    active_weight = 0
    usable_weight = 0
    total_points = 0.0
    criteria_points = 0.0
    criteria_weight = 0
    policy_points = 0.0
    policy_weight = 0

    for name, weight in preferences["criteria_weights"].items():
        active_weight += weight
        evaluation = evaluations.get(name)
        reason = None
        if not evaluation or evaluation.get("score") is None:
            reason = "Not Available"
        elif not evaluation.get("verified", False) and not include_unverified:
            reason = "Unverified"
        if reason:
            missing.append({"name": name, "type": "criterion", "reason": reason})
            continue

        match = evaluation["score"] / 10 * 100
        usable_weight += weight
        criteria_weight += weight
        criteria_points += weight * match
        total_points += weight * match
        items.append({
            "name": name,
            "type": "criterion",
            "weight": weight,
            "candidate_value": evaluation["score"],
            "user_preference": None,
            "match": match,
            "contribution": None,
            "explanation": evaluation.get("explanation"),
            "source": evaluation.get("evidence_source"),
            "verified": bool(evaluation.get("verified")),
        })

    for name, preference in preferences["policies"].items():
        if preference["preference"] is None:
            continue  # no preference: excluded entirely, not marked missing
        weight = preference["weight"]
        active_weight += weight
        policy = policies.get(name)
        reason = None
        if not policy or policy.get("position") is None:
            reason = "Not Available"
        elif not policy.get("verified", False) and not include_unverified:
            reason = "Unverified"
        if reason:
            missing.append({"name": name, "type": "policy", "reason": reason})
            continue

        match = policy_match(preference["preference"], policy["position"])
        usable_weight += weight
        policy_weight += weight
        policy_points += weight * match
        total_points += weight * match
        items.append({
            "name": name,
            "type": "policy",
            "weight": weight,
            "candidate_value": policy["position"],
            "user_preference": preference["preference"],
            "match": match,
            "contribution": None,
            "explanation": policy.get("title"),
            "source": policy.get("source"),
            "verified": bool(policy.get("verified")),
        })

    coverage = (usable_weight / active_weight) if active_weight else 0.0
    insufficient = usable_weight == 0 or coverage < min_coverage
    compatibility = None if insufficient else round(total_points / usable_weight, 4)

    for item in items:
        item["contribution"] = (
            round(item["weight"] * item["match"] / usable_weight, 4)
            if usable_weight else None
        )

    result = {
        "candidate_id": candidate.get("id"),
        "name": candidate.get("name"),
        "position": candidate.get("position"),
        "compatibility": compatibility,
        "insufficient_evidence": insufficient,
        "coverage": coverage,
        "criteria": {
            "percent": round(criteria_points / criteria_weight, 4) if criteria_weight else None,
            "weight_used": criteria_weight,
        },
        "policy": {
            "percent": round(policy_points / policy_weight, 4) if policy_weight else None,
            "weight_used": policy_weight,
        },
        "items": items,
        "missing": missing,
    }
    result["explanation"] = explain(result)
    return result


def rank_candidates(results):
    """Sort by compatibility (highest first), then name; share ranks on ties."""
    ordered = sorted(
        results,
        key=lambda r: (
            r["compatibility"] is None,
            -(r["compatibility"] or 0),
            (r["name"] or "").lower(),
        ),
    )
    previous = object()
    previous_rank = 0
    for index, result in enumerate(ordered, start=1):
        key = (result["compatibility"] is None, result["compatibility"])
        if index > 1 and key == previous:
            result["rank"] = previous_rank
        else:
            result["rank"] = index
            previous_rank = index
        previous = key
        result["tied"] = False

    counts = {}
    for result in ordered:
        counts[result["rank"]] = counts.get(result["rank"], 0) + 1
    for result in ordered:
        result["tied"] = counts[result["rank"]] > 1
    return ordered


def recommend(candidates, preferences, min_coverage=DEFAULT_MIN_COVERAGE):
    """Return {position: [scored candidates sorted by rank]}."""
    grouped = {}
    for candidate in candidates:
        scored = score_candidate(candidate, preferences, min_coverage)
        grouped.setdefault(scored["position"], []).append(scored)
    return {position: rank_candidates(rows) for position, rows in grouped.items()}
